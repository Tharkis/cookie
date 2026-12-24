"""Meals on hand, stock, stores and shopping lists.

Everything here shares the recipe database. Stock is one count per item: an item such as
"Butter" has the same count in every meal that uses it and on every shopping list.
"""
import json
import re
import sqlite3
from collections import defaultdict
from datetime import datetime

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template, request,
                   session, url_for)

bp = Blueprint("pantry", __name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS stores (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    abbr     TEXT NOT NULL,
    color    TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS item_types (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    name     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS items (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL UNIQUE COLLATE NOCASE,
    type_id       INTEGER REFERENCES item_types(id) ON DELETE SET NULL,
    count         INTEGER NOT NULL DEFAULT 0,
    pref_store_id INTEGER REFERENCES stores(id) ON DELETE SET NULL,
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS item_stores (
    item_id  INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    store_id INTEGER NOT NULL REFERENCES stores(id) ON DELETE CASCADE,
    PRIMARY KEY (item_id, store_id)
);
CREATE TABLE IF NOT EXISTS meals (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    count      INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS meal_recipes (
    meal_id   INTEGER NOT NULL REFERENCES meals(id) ON DELETE CASCADE,
    recipe_id INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    PRIMARY KEY (meal_id, recipe_id)
);
CREATE TABLE IF NOT EXISTS meal_items (
    meal_id INTEGER NOT NULL REFERENCES meals(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    PRIMARY KEY (meal_id, item_id)
);
CREATE TABLE IF NOT EXISTS shopping_lists (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    done_at    TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS list_entries (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    list_id  INTEGER NOT NULL REFERENCES shopping_lists(id) ON DELETE CASCADE,
    item_id  INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    qty      INTEGER NOT NULL DEFAULT 1,
    got      INTEGER NOT NULL DEFAULT 0,
    store_id INTEGER REFERENCES stores(id) ON DELETE SET NULL,
    UNIQUE (list_id, item_id)
);
"""

DEFAULT_TYPES = ["Produce", "Dairy & eggs", "Meat", "Bakery", "Pantry", "Frozen",
                 "Household", "Pet", "Personal care"]
STORE_COLORS = ["#b23a3a", "#c27c12", "#2f5f9e", "#7a4fa0", "#2e8a6e", "#8a5a44",
                "#3e6f73", "#9c4f7a"]
NO_STORE = 10_000


def init_schema(db):
    db.executescript(SCHEMA)


def seed(db):
    """First time the shopping tables exist: add the default item types."""
    for i, name in enumerate(DEFAULT_TYPES):
        db.execute("INSERT OR IGNORE INTO item_types(name, position) VALUES (?, ?)", (name, i))


# ---------------------------------------------------------------- helpers

def db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DB_PATH"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def q(sql, params=()):
    return db().execute(sql, params).fetchall()


def q1(sql, params=()):
    return db().execute(sql, params).fetchone()


def form_int(name, default=0, src=None):
    src = request.form if src is None else src
    try:
        return int(src.get(name, default))
    except (TypeError, ValueError):
        return default


def clean(text, limit=80):
    return re.sub(r"\s+", " ", text or "").strip()[:limit]


def safe_next(default):
    nxt = request.form.get("next") or request.args.get("next") or ""
    return nxt if nxt.startswith("/") and not nxt.startswith("//") else default


def back(default):
    return redirect(safe_next(default))


def toast(msg, undo=None, link=None):
    """A short message at the bottom of the screen, optionally with an Undo or a link."""
    flash(json.dumps({"msg": msg, "undo": undo, "link": link}), "toast")


def setting(key, default=None):
    row = q1("SELECT value FROM settings WHERE key = ?", (key,))
    return row[0] if row else default


def set_setting(key, value):
    db().execute("INSERT INTO settings(key, value) VALUES (?, ?) "
                 "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, str(value)))


def get_or_404(table, row_id):
    row = q1(f"SELECT * FROM {table} WHERE id = ?", (row_id,))
    if row is None:
        abort(404)
    return row


def all_stores():
    if "stores" not in g:
        g.stores = q("SELECT * FROM stores ORDER BY position, name COLLATE NOCASE")
    return g.stores


def store_map():
    return {s["id"]: s for s in all_stores()}


def store_pos(store_id):
    for i, s in enumerate(all_stores()):
        if s["id"] == store_id:
            return i
    return NO_STORE


def all_types():
    return q("SELECT * FROM item_types ORDER BY position, name COLLATE NOCASE")


def valid_id(table, value):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return None
    return value if q1(f"SELECT 1 FROM {table} WHERE id = ?", (value,)) else None


def default_type_id():
    row = q1("SELECT id FROM item_types WHERE name = 'Pantry'")
    return row[0] if row else None


def load_items(where="", params=()):
    rows = q(f"""SELECT i.*, t.name AS type_name, COALESCE(t.position, 999) AS type_pos
                 FROM items i LEFT JOIN item_types t ON t.id = i.type_id {where}
                 ORDER BY i.name COLLATE NOCASE""", params)
    links = defaultdict(list)
    for r in q("SELECT item_id, store_id FROM item_stores"):
        links[r[0]].append(r[1])
    out = []
    for r in rows:
        d = dict(r)
        d["stores"] = sorted(links[d["id"]], key=store_pos)
        d["type_name"] = d["type_name"] or "Other"
        out.append(d)
    return out


def item_by_name(name):
    name = clean(name)
    if not name:
        return None
    row = q1("SELECT * FROM items WHERE name = ?", (name,))
    if row is None and len(name) > 3:   # "Egg" finds "Eggs" and the other way round
        alt = name[:-1] if name.lower().endswith("s") else name + "s"
        row = q1("SELECT * FROM items WHERE name = ?", (alt,))
    return row


def create_item(name, type_id=None, store_id=None, count=0):
    cur = db().execute("INSERT INTO items(name, type_id, count, pref_store_id) VALUES (?, ?, ?, ?)",
                       (name, type_id, max(0, count), store_id))
    if store_id:
        db().execute("INSERT OR IGNORE INTO item_stores VALUES (?, ?)", (cur.lastrowid, store_id))
    return cur.lastrowid


def today():
    d = datetime.now()
    return f"{d:%b} {d.day}"


def current_lists():
    return q("""SELECT l.*,
                   (SELECT COUNT(*) FROM list_entries e WHERE e.list_id = l.id AND e.got = 0) AS left_n
                FROM shopping_lists l WHERE l.done_at IS NULL ORDER BY l.id""")


def active_list(remember=True):
    lid = setting("active_list")
    row = q1("SELECT * FROM shopping_lists WHERE id = ? AND done_at IS NULL", (lid,)) if lid else None
    if row is None:
        row = q1("SELECT * FROM shopping_lists WHERE done_at IS NULL ORDER BY id LIMIT 1")
        if row is not None and remember:
            set_setting("active_list", row["id"])
    return row


def new_list(name=None):
    cur = db().execute("INSERT INTO shopping_lists(name) VALUES (?)",
                       (clean(name) or f"Groceries {today()}",))
    set_setting("active_list", cur.lastrowid)
    return get_or_404("shopping_lists", cur.lastrowid)


def on_list_ids(lst):
    if lst is None:
        return set()
    return {r[0] for r in q("SELECT item_id FROM list_entries WHERE list_id = ? AND got = 0",
                            (lst["id"],))}


def add_to_list(item_id, qty, lst, store_id=None):
    """Put an item on a list (or add to its quantity). Returns an undo for the toast, or None."""
    qty = max(1, qty)
    item = q1("SELECT pref_store_id FROM items WHERE id = ?", (item_id,))
    store_id = store_id if store_id and store_id != item["pref_store_id"] else None
    e = q1("SELECT * FROM list_entries WHERE list_id = ? AND item_id = ?", (lst["id"], item_id))
    if e is None:
        cur = db().execute("INSERT INTO list_entries(list_id, item_id, qty, store_id) VALUES (?, ?, ?, ?)",
                           (lst["id"], item_id, qty, store_id))
        return {"url": url_for("pantry.entry_delete", entry_id=cur.lastrowid), "fields": {}}
    if e["got"]:   # already bought once on this trip; she needs more
        db().execute("UPDATE list_entries SET got = 0, qty = ? WHERE id = ?", (qty, e["id"]))
        return None
    db().execute("UPDATE list_entries SET qty = qty + ? WHERE id = ?", (qty, e["id"]))
    if store_id:
        db().execute("UPDATE list_entries SET store_id = ? WHERE id = ?", (store_id, e["id"]))
    return {"url": url_for("pantry.entry_qty", entry_id=e["id"]), "fields": {"delta": -qty}}


def grouped(rows, by, item_of, store_of):
    """Group rows by store (in the stores' order, 'No store' last) or by item type."""
    stores = store_map()
    buckets = defaultdict(list)
    for r in rows:
        if by == "store":
            sid = store_of(r)
            buckets[sid if sid in stores else None].append(r)
        else:
            it = item_of(r)
            buckets[(it["type_pos"], it["type_name"])].append(r)
    if by == "store":
        keys = sorted(buckets, key=store_pos)
        return [{"store": stores.get(k), "label": stores[k]["name"] if k in stores else "No store",
                 "rows": buckets[k]} for k in keys]
    return [{"store": None, "label": k[1], "rows": buckets[k]} for k in sorted(buckets)]


UNIT_RE = re.compile(
    r"^(cups?|c\.|tbsps?|tablespoons?|tsps?|teaspoons?|oz|ounces?|lbs?|pounds?|grams?|g|kg|ml|"
    r"large|small|medium|pinch(?: of)?|dash(?: of)?|of|cans?|packages?|pkgs?|sticks?|dry|active|"
    r"warm|cold|softened|melted|fresh|chopped|minced|diced)\b\.?\s*", re.I)


def guess_item(line):
    """'7-9 cups bread flour, divided' -> 'Bread flour'."""
    s = re.sub(r"\(.*?\)", " ", line).split(",")[0]
    s = re.sub(r"^[\d\s/.+½¼¾⅓⅔-]+", "", s)
    for _ in range(4):
        s = UNIT_RE.sub("", s)
        s = re.sub(r"^[\d\s/.+½¼¾⅓⅔-]+", "", s)
    s = re.sub(r"\s+", " ", s).strip(" -*")
    return (s[:1].upper() + s[1:]) if s else line.strip()


def recipe_meals(recipe_id):
    return q("""SELECT m.id, m.name FROM meals m JOIN meal_recipes mr ON mr.meal_id = m.id
                WHERE mr.recipe_id = ? ORDER BY m.name COLLATE NOCASE""", (recipe_id,))


def meal_by_id(meal_id):
    return q1("SELECT id, name FROM meals WHERE id = ?", (meal_id,)) if meal_id else None


@bp.app_template_filter("shortdate")
def shortdate(text):
    try:
        d = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return text or ""
    return f"{d:%b} {d.day}" if d.year == datetime.now().year else f"{d:%b} {d.day}, {d.year}"


@bp.app_template_filter("fromjson")
def fromjson(text):
    try:
        return json.loads(text)
    except ValueError:
        return {"msg": text}


@bp.app_context_processor
def inject():
    ep = request.endpoint or ""
    if ep.startswith("pantry.meal"):
        section = "meals"
    elif ep.startswith("pantry."):
        section = "shop"
    elif ep == "view_recipe" and request.args.get("meal"):
        section = "meals"
    else:
        section = "recipes"
    try:
        lst = active_list(remember=False)
        shop_n = q1("SELECT COUNT(*) FROM list_entries WHERE list_id = ? AND got = 0",
                    (lst["id"],))[0] if lst else 0
        display = setting("store_display", "icons")
    except sqlite3.Error:
        shop_n, display = 0, "icons"
    return {"section": section, "shop_count": shop_n, "store_display": display,
            "stores_by_id": store_map() if ep.startswith("pantry.") else {},
            "guess_item": guess_item}


# ---------------------------------------------------------------- meals

@bp.route("/meals")
def meals():
    rows = q("SELECT * FROM meals ORDER BY name COLLATE NOCASE")
    recipes_by_meal = defaultdict(list)
    for r in q("""SELECT mr.meal_id, r.id, r.name FROM meal_recipes mr
                  JOIN recipes r ON r.id = mr.recipe_id ORDER BY r.name COLLATE NOCASE"""):
        recipes_by_meal[r["meal_id"]].append(r)
    items = {i["id"]: i for i in load_items()}
    items_by_meal = defaultdict(list)
    for r in q("SELECT meal_id, item_id FROM meal_items ORDER BY rowid"):
        items_by_meal[r[0]].append(items[r[1]])
    lst = active_list(remember=False)
    new = [m for c, m in session.get("_flashes", []) if c == "new"]
    return render_template(
        "meals.html", meals=rows, open_id=request.args.get("open", type=int),
        recipes_by_meal=recipes_by_meal, items_by_meal=items_by_meal,
        all_recipes=q("SELECT id, name FROM recipes ORDER BY name COLLATE NOCASE"),
        item_names=[i["name"] for i in items.values()], on_list=on_list_ids(lst), active=lst,
        new_id=int(new[-1]) if new else None, total=sum(m["count"] for m in rows))


@bp.route("/meals/add", methods=["POST"])
def meal_add():
    name = clean(request.form.get("name"))
    if name:
        cur = db().execute("INSERT INTO meals(name, count) VALUES (?, ?)",
                           (name, max(0, form_int("count", 1))))
        db().commit()
        flash(str(cur.lastrowid), "new")
    return redirect(url_for("pantry.meals"))


@bp.route("/meals/<int:meal_id>/count", methods=["POST"])
def meal_count(meal_id):
    get_or_404("meals", meal_id)
    db().execute("UPDATE meals SET count = MAX(0, count + ?) WHERE id = ?",
                 (form_int("delta"), meal_id))
    db().commit()
    return back(url_for("pantry.meals"))


@bp.route("/meals/<int:meal_id>/rename", methods=["POST"])
def meal_rename(meal_id):
    get_or_404("meals", meal_id)
    name = clean(request.form.get("name"))
    if name:
        db().execute("UPDATE meals SET name = ? WHERE id = ?", (name, meal_id))
        db().commit()
    return back(url_for("pantry.meals", open=meal_id))


@bp.route("/meals/<int:meal_id>/delete", methods=["POST"])
def meal_delete(meal_id):
    m = get_or_404("meals", meal_id)
    db().execute("DELETE FROM meals WHERE id = ?", (meal_id,))
    db().commit()
    toast(f"Deleted {m['name']}")
    return redirect(url_for("pantry.meals"))


@bp.route("/meals/<int:meal_id>/recipes", methods=["POST"])
def meal_recipe_add(meal_id):
    get_or_404("meals", meal_id)
    rid = valid_id("recipes", request.form.get("recipe_id"))
    if rid:
        db().execute("INSERT OR IGNORE INTO meal_recipes VALUES (?, ?)", (meal_id, rid))
        db().commit()
    return back(url_for("pantry.meals", open=meal_id))


@bp.route("/meals/<int:meal_id>/recipes/<int:recipe_id>/remove", methods=["POST"])
def meal_recipe_remove(meal_id, recipe_id):
    db().execute("DELETE FROM meal_recipes WHERE meal_id = ? AND recipe_id = ?", (meal_id, recipe_id))
    db().commit()
    return back(url_for("pantry.meals", open=meal_id))


@bp.route("/meals/<int:meal_id>/items", methods=["POST"])
def meal_item_add(meal_id):
    get_or_404("meals", meal_id)
    name = clean(request.form.get("name"))
    if name:
        item = item_by_name(name)
        if item is None:
            iid = create_item(name, default_type_id())
            toast(f"{name} is new, so it went into Stock as Pantry with no store.",
                  link={"url": url_for("pantry.item_edit", item_id=iid,
                                       next=url_for("pantry.meals", open=meal_id)),
                        "label": "Set type & store"})
        else:
            iid = item["id"]
        db().execute("INSERT OR IGNORE INTO meal_items VALUES (?, ?)", (meal_id, iid))
        db().commit()
    return back(url_for("pantry.meals", open=meal_id))


@bp.route("/meals/<int:meal_id>/items/<int:item_id>/remove", methods=["POST"])
def meal_item_remove(meal_id, item_id):
    db().execute("DELETE FROM meal_items WHERE meal_id = ? AND item_id = ?", (meal_id, item_id))
    db().commit()
    return back(url_for("pantry.meals", open=meal_id))


@bp.route("/meals/<int:meal_id>/add-missing", methods=["POST"])
def meal_add_missing(meal_id):
    get_or_404("meals", meal_id)
    lst = active_list() or new_list()
    on = {r[0] for r in q("SELECT item_id FROM list_entries WHERE list_id = ?", (lst["id"],))}
    ids = [r[0] for r in q("""SELECT i.id FROM meal_items mi JOIN items i ON i.id = mi.item_id
                              WHERE mi.meal_id = ? AND i.count <= 0""", (meal_id,)) if r[0] not in on]
    entry_ids = []
    for iid in ids:
        add_to_list(iid, 1, lst)
        entry_ids.append(q1("SELECT id FROM list_entries WHERE list_id = ? AND item_id = ?",
                            (lst["id"], iid))[0])
    db().commit()
    if ids:
        toast(f"Added {len(ids)} item{'s' if len(ids) != 1 else ''} to {lst['name']}",
              undo={"url": url_for("pantry.entries_remove"),
                    "fields": {"ids": ",".join(map(str, entry_ids))}})
    return back(url_for("pantry.meals", open=meal_id))


# ---------------------------------------------------------------- items / stock

@bp.route("/items/<int:item_id>/count", methods=["POST"])
def item_count(item_id):
    get_or_404("items", item_id)
    db().execute("UPDATE items SET count = MAX(0, count + ?) WHERE id = ?", (form_int("delta"), item_id))
    db().commit()
    return back(url_for("pantry.stock"))


@bp.route("/items/add", methods=["POST"])
def item_add():
    name = clean(request.form.get("name"))
    if name:
        existing = item_by_name(name)
        if existing:
            toast(f"{existing['name']} is already in Stock.")
        else:
            iid = create_item(name, valid_id("item_types", request.form.get("type_id")),
                              valid_id("stores", request.form.get("store_id")), form_int("count", 1))
            db().commit()
            flash(str(iid), "new")
    return back(url_for("pantry.stock"))


@bp.route("/items/<int:item_id>", methods=["GET", "POST"])
def item_edit(item_id):
    get_or_404("items", item_id)
    if request.method == "POST":
        name = clean(request.form.get("name"))
        clash = item_by_name(name) if name else None
        if clash and clash["id"] != item_id and clash["name"].lower() == name.lower():
            toast(f"There's already an item called {clash['name']}.")
            name = None
        stores = {s for s in (valid_id("stores", v) for v in request.form.getlist("stores")) if s}
        pref = valid_id("stores", request.form.get("pref"))
        if pref not in stores:
            pref = min(stores, key=store_pos) if stores else None
        d = db()
        if name:
            d.execute("UPDATE items SET name = ? WHERE id = ?", (name, item_id))
        d.execute("UPDATE items SET type_id = ?, pref_store_id = ?, count = ? WHERE id = ?",
                  (valid_id("item_types", request.form.get("type_id")), pref,
                   max(0, form_int("count", 0)), item_id))
        d.execute("DELETE FROM item_stores WHERE item_id = ?", (item_id,))
        for s in stores:
            d.execute("INSERT INTO item_stores VALUES (?, ?)", (item_id, s))
        d.commit()
        return back(url_for("pantry.stock"))
    item = load_items("WHERE i.id = ?", (item_id,))[0]
    lst = active_list(remember=False)
    return render_template("item_edit.html", item=item, types=all_types(), stores=all_stores(),
                           on_list=on_list_ids(lst), active=lst,
                           used_in=q("""SELECT m.id, m.name FROM meals m JOIN meal_items mi
                                        ON mi.meal_id = m.id WHERE mi.item_id = ?
                                        ORDER BY m.name COLLATE NOCASE""", (item_id,)))


@bp.route("/items/<int:item_id>/delete", methods=["POST"])
def item_delete(item_id):
    item = get_or_404("items", item_id)
    db().execute("DELETE FROM items WHERE id = ?", (item_id,))
    db().commit()
    toast(f"Deleted {item['name']}")
    return redirect(url_for("pantry.stock"))


@bp.route("/shopping/stock")
def stock():
    by = request.args.get("group")
    if by in ("type", "store"):
        session["stock_group"] = by
    by = session.get("stock_group", "type")
    items = load_items()
    lst = active_list(remember=False)

    def key(i):
        return store_pos(i["pref_store_id"]) if by == "store" else i["type_pos"]
    outs = sorted((i for i in items if i["count"] <= 0), key=lambda i: (key(i), i["name"].lower()))
    groups = grouped([i for i in items if i["count"] > 0], by, lambda i: i, lambda i: i["pref_store_id"])
    new = [m for c, m in session.get("_flashes", []) if c == "new"]
    return render_template("stock.html", by=by, outs=outs, groups=groups, n_items=len(items),
                           types=all_types(), stores=all_stores(), on_list=on_list_ids(lst),
                           active=lst, new_id=int(new[-1]) if new else None, n_out=len(outs))


# ---------------------------------------------------------------- adding to a list

@bp.route("/cart/new")
def cart_new():
    name = clean(request.args.get("name"))
    item = item_by_name(name)
    if item:
        item = load_items("WHERE i.id = ?", (item["id"],))[0]
    lst = active_list(remember=False)
    return render_template("cart_new.html", name=item["name"] if item else name, item=item,
                           src=request.args.get("src", ""), types=all_types(), stores=all_stores(),
                           lists=current_lists(), active=lst, list_id=request.args.get("list", type=int),
                           item_names=[r[0] for r in q("SELECT name FROM items ORDER BY name COLLATE NOCASE")],
                           next=safe_next(url_for("pantry.shopping")), default_type=default_type_id())


@bp.route("/cart", methods=["POST"])
def cart():
    """Add an item to a shopping list from anywhere in the app."""
    f = request.form
    nxt = safe_next(url_for("pantry.shopping"))
    item_id = valid_id("items", f.get("item_id"))
    name = clean(f.get("name"))
    store_id = valid_id("stores", f.get("store_id"))
    if item_id is None:
        item = item_by_name(name)
        if item is not None:
            item_id = item["id"]
        elif name and "type_id" in f:   # the full form, so we know its type and store
            item_id = create_item(name, valid_id("item_types", f.get("type_id")), store_id)
        elif name:
            return redirect(url_for("pantry.cart_new", name=name, next=nxt, list=f.get("list")))
        else:
            return redirect(nxt)
    elif store_id and not q1("SELECT 1 FROM item_stores WHERE item_id = ? AND store_id = ?",
                             (item_id, store_id)):
        db().execute("INSERT INTO item_stores VALUES (?, ?)", (item_id, store_id))
        if not q1("SELECT pref_store_id FROM items WHERE id = ?", (item_id,))[0]:
            db().execute("UPDATE items SET pref_store_id = ? WHERE id = ?", (store_id, item_id))

    if f.get("list") == "new":
        lst = new_list()
    else:
        lid = valid_id("shopping_lists", f.get("list"))
        lst = q1("SELECT * FROM shopping_lists WHERE id = ? AND done_at IS NULL", (lid,)) if lid else None
        lst = lst or active_list() or new_list()
    item = q1("SELECT name FROM items WHERE id = ?", (item_id,))
    if f.get("mode") == "once" and item_id in on_list_ids(lst):
        toast(f"{item['name']} is already on {lst['name']}")
    else:
        undo = add_to_list(item_id, form_int("qty", 1), lst, store_id)
        toast(f"Added {item['name']} to {lst['name']}", undo=undo)
    db().commit()
    return redirect(nxt)


# ---------------------------------------------------------------- shopping lists

@bp.route("/shopping")
def shopping():
    lid = request.args.get("list", type=int)
    if lid and q1("SELECT 1 FROM shopping_lists WHERE id = ? AND done_at IS NULL", (lid,)):
        set_setting("active_list", lid)
    by = request.args.get("group")
    if by in ("store", "type"):
        session["list_group"] = by
    by = session.get("list_group", "store")
    lst = active_list()
    db().commit()
    groups, oos, got_n, total = [], [], 0, 0
    if lst:
        items = {i["id"]: i for i in load_items()}
        entries = []
        for e in q("SELECT * FROM list_entries WHERE list_id = ?", (lst["id"],)):
            e = dict(e)
            e["item"] = items[e["item_id"]]
            e["buy_at"] = e["store_id"] or e["item"]["pref_store_id"]
            entries.append(e)
        on = {e["item_id"] for e in entries}
        oos = sorted((i for i in items.values() if i["count"] <= 0 and i["id"] not in on),
                     key=lambda i: (store_pos(i["pref_store_id"]), i["name"].lower()))
        groups = grouped(entries, by, lambda e: e["item"], lambda e: e["buy_at"])
        for grp in groups:
            grp["rows"].sort(key=lambda e: (e["got"], e["item"]["count"] > 0, e["item"]["name"].lower()))
            grp["left"] = sum(1 for e in grp["rows"] if not e["got"])
        got_n, total = sum(e["got"] for e in entries), len(entries)
    show_done = request.args.get("done") == "1"
    done = q("""SELECT l.*, (SELECT COUNT(*) FROM list_entries e WHERE e.list_id = l.id) AS total
                FROM shopping_lists l WHERE l.done_at IS NOT NULL
                ORDER BY l.done_at DESC LIMIT 40""") if show_done else []
    n_done = q1("SELECT COUNT(*) FROM shopping_lists WHERE done_at IS NOT NULL")[0]
    new_entry = [m for c, m in session.get("_flashes", []) if c == "new"]
    return render_template(
        "shopping.html", lst=lst, lists=current_lists(), by=by, groups=groups, oos=oos,
        got_n=got_n, total=total, show_done=show_done, done=done, n_done=n_done,
        new_list_open=request.args.get("new") == "1", default_list_name=f"Groceries {today()}",
        item_names=[r[0] for r in q("SELECT name FROM items ORDER BY name COLLATE NOCASE")],
        n_out=q1("SELECT COUNT(*) FROM items WHERE count <= 0")[0],
        new_id=int(new_entry[-1]) if new_entry else None)


@bp.route("/lists/add", methods=["POST"])
def list_add():
    new_list(request.form.get("name"))
    db().commit()
    return redirect(url_for("pantry.shopping"))


@bp.route("/lists/<int:list_id>/rename", methods=["POST"])
def list_rename(list_id):
    get_or_404("shopping_lists", list_id)
    name = clean(request.form.get("name"))
    if name:
        db().execute("UPDATE shopping_lists SET name = ? WHERE id = ?", (name, list_id))
        db().commit()
    return back(url_for("pantry.shopping"))


@bp.route("/lists/<int:list_id>/items", methods=["POST"])
def list_item_add(list_id):
    lst = get_or_404("shopping_lists", list_id)
    name = clean(request.form.get("name"))
    if not name:
        return redirect(url_for("pantry.shopping"))
    item = item_by_name(name)
    if item is None:
        return redirect(url_for("pantry.cart_new", name=name, list=list_id,
                                next=url_for("pantry.shopping")))
    add_to_list(item["id"], form_int("qty", 1), lst)
    db().commit()
    flash(str(item["id"]), "new")
    return redirect(url_for("pantry.shopping"))


@bp.route("/lists/<int:list_id>/add-out", methods=["POST"])
def list_add_out(list_id):
    lst = q1("SELECT * FROM shopping_lists WHERE id = ? AND done_at IS NULL", (list_id,)) \
        if list_id else None
    lst = lst or active_list() or new_list()
    on = {r[0] for r in q("SELECT item_id FROM list_entries WHERE list_id = ?", (lst["id"],))}
    ids = [r[0] for r in q("SELECT id FROM items WHERE count <= 0") if r[0] not in on]
    entry_ids = []
    for iid in ids:
        add_to_list(iid, 1, lst)
        entry_ids.append(q1("SELECT id FROM list_entries WHERE list_id = ? AND item_id = ?",
                            (lst["id"], iid))[0])
    db().commit()
    if ids:
        toast(f"Added {len(ids)} item{'s' if len(ids) != 1 else ''} to {lst['name']}",
              undo={"url": url_for("pantry.entries_remove"),
                    "fields": {"ids": ",".join(map(str, entry_ids))}})
    return back(url_for("pantry.shopping"))


def archive(list_id):
    db().execute("UPDATE shopping_lists SET done_at = ? WHERE id = ?",
                 (datetime.now().isoformat(timespec="seconds"), list_id))
    if setting("active_list") == str(list_id):
        nxt = q1("SELECT id FROM shopping_lists WHERE done_at IS NULL ORDER BY id LIMIT 1")
        set_setting("active_list", nxt[0] if nxt else "")


@bp.route("/lists/<int:list_id>/done", methods=["POST"])
def list_done(list_id):
    lst = get_or_404("shopping_lists", list_id)
    if q1("SELECT 1 FROM list_entries WHERE list_id = ? AND got = 0", (list_id,)):
        return redirect(url_for("pantry.list_finish", list_id=list_id))
    archive(list_id)
    db().commit()
    toast(f"{lst['name']} is done and archived",
          undo={"url": url_for("pantry.list_reopen", list_id=list_id), "fields": {}})
    return redirect(url_for("pantry.shopping"))


@bp.route("/lists/<int:list_id>/finish")
def list_finish(list_id):
    lst = get_or_404("shopping_lists", list_id)
    if lst["done_at"]:
        return redirect(url_for("pantry.shopping"))
    left = q("""SELECT i.name, e.qty FROM list_entries e JOIN items i ON i.id = e.item_id
                WHERE e.list_id = ? AND e.got = 0 ORDER BY i.name COLLATE NOCASE""", (list_id,))
    others = [l for l in current_lists() if l["id"] != list_id]
    return render_template("list_finish.html", lst=lst, left=left, others=others)


@bp.route("/lists/<int:list_id>/archive", methods=["POST"])
def list_archive(list_id):
    lst = get_or_404("shopping_lists", list_id)
    move_to = "" if request.form.get("skip") else request.form.get("move_to", "")
    msg = f"{lst['name']} is done and archived"
    if move_to:
        if move_to == "new":
            tgt = new_list()
        else:
            tgt = q1("SELECT * FROM shopping_lists WHERE id = ? AND done_at IS NULL AND id != ?",
                     (form_int("move_to"), list_id))
        if tgt:
            left = q("SELECT * FROM list_entries WHERE list_id = ? AND got = 0", (list_id,))
            for e in left:
                add_to_list(e["item_id"], e["qty"], tgt, e["store_id"])
            db().execute("DELETE FROM list_entries WHERE list_id = ? AND got = 0", (list_id,))
            msg += f". {len(left)} item{'s' if len(left) != 1 else ''} moved to {tgt['name']}"
    archive(list_id)
    if move_to and tgt:
        set_setting("active_list", tgt["id"])
    db().commit()
    toast(msg)
    return redirect(url_for("pantry.shopping"))


@bp.route("/lists/<int:list_id>/reopen", methods=["POST"])
def list_reopen(list_id):
    get_or_404("shopping_lists", list_id)
    db().execute("UPDATE shopping_lists SET done_at = NULL WHERE id = ?", (list_id,))
    set_setting("active_list", list_id)
    db().commit()
    return redirect(url_for("pantry.shopping"))


@bp.route("/lists/<int:list_id>/delete", methods=["POST"])
def list_delete(list_id):
    lst = get_or_404("shopping_lists", list_id)
    db().execute("DELETE FROM shopping_lists WHERE id = ?", (list_id,))
    db().commit()
    toast(f"Deleted {lst['name']}")
    return back(url_for("pantry.shopping", done=1))


# ---------------------------------------------------------------- list entries

def entry_or_404(entry_id):
    return get_or_404("list_entries", entry_id)


@bp.route("/entries/<int:entry_id>/got", methods=["POST"])
def entry_got(entry_id):
    """Tick an item off. Buying it adds the quantity to stock; unticking takes it back off."""
    e = entry_or_404(entry_id)
    got = 0 if e["got"] else 1
    db().execute("UPDATE list_entries SET got = ? WHERE id = ?", (got, entry_id))
    db().execute("UPDATE items SET count = MAX(0, count + ?) WHERE id = ?",
                 (e["qty"] if got else -e["qty"], e["item_id"]))
    db().commit()
    return back(url_for("pantry.shopping"))


@bp.route("/entries/<int:entry_id>/qty", methods=["POST"])
def entry_qty(entry_id):
    e = entry_or_404(entry_id)
    if not e["got"]:
        db().execute("UPDATE list_entries SET qty = MAX(1, qty + ?) WHERE id = ?",
                     (form_int("delta"), entry_id))
        db().commit()
    return back(url_for("pantry.shopping"))


@bp.route("/entries/<int:entry_id>/store", methods=["POST"])
def entry_store(entry_id):
    e = entry_or_404(entry_id)
    sid = valid_id("stores", request.form.get("store_id"))
    pref = q1("SELECT pref_store_id FROM items WHERE id = ?", (e["item_id"],))[0]
    db().execute("UPDATE list_entries SET store_id = ? WHERE id = ?",
                 (None if sid == pref else sid, entry_id))
    db().commit()
    return back(url_for("pantry.shopping"))


@bp.route("/entries/<int:entry_id>/delete", methods=["POST"])
def entry_delete(entry_id):
    e = q1("SELECT * FROM list_entries WHERE id = ?", (entry_id,))
    if e is not None:
        if e["got"]:   # it was counted into stock when ticked; take that back off
            db().execute("UPDATE items SET count = MAX(0, count - ?) WHERE id = ?",
                         (e["qty"], e["item_id"]))
        db().execute("DELETE FROM list_entries WHERE id = ?", (entry_id,))
        db().commit()
    return back(url_for("pantry.shopping"))


@bp.route("/entries/remove", methods=["POST"])
def entries_remove():
    ids = [int(x) for x in request.form.get("ids", "").split(",") if x.strip().isdigit()]
    for eid in ids:
        db().execute("DELETE FROM list_entries WHERE id = ? AND got = 0", (eid,))
    db().commit()
    return back(url_for("pantry.shopping"))


# ---------------------------------------------------------------- stores and types

@bp.route("/shopping/stores")
def stores_page():
    counts = {r[0]: r[1] for r in q("SELECT store_id, COUNT(*) FROM item_stores GROUP BY store_id")}
    tcounts = {r[0]: r[1] for r in q("SELECT type_id, COUNT(*) FROM items GROUP BY type_id")}
    return render_template("stores.html", stores=all_stores(), types=all_types(), counts=counts,
                           tcounts=tcounts, colors=STORE_COLORS,
                           next_color=STORE_COLORS[len(all_stores()) % len(STORE_COLORS)])


def abbr_for(name, given):
    given = clean(given, 3)
    if given:
        return given
    words = name.split()
    return (words[0][0] + words[1][0]).upper() if len(words) > 1 else name[:2].capitalize()


def valid_color(c):
    return c if re.fullmatch(r"#[0-9a-fA-F]{6}", c or "") else STORE_COLORS[0]


def next_position(table):
    return q1(f"SELECT COALESCE(MAX(position), -1) + 1 FROM {table}")[0]


@bp.route("/stores/add", methods=["POST"])
def store_add():
    name = clean(request.form.get("name"), 40)
    if name:
        try:
            db().execute("INSERT INTO stores(name, abbr, color, position) VALUES (?, ?, ?, ?)",
                         (name, abbr_for(name, request.form.get("abbr")),
                          valid_color(request.form.get("color")), next_position("stores")))
            db().commit()
        except sqlite3.IntegrityError:
            toast(f"There's already a store called {name}.")
    return redirect(url_for("pantry.stores_page"))


@bp.route("/stores/<int:store_id>", methods=["POST"])
def store_update(store_id):
    s = get_or_404("stores", store_id)
    name = clean(request.form.get("name"), 40) or s["name"]
    try:
        db().execute("UPDATE stores SET name = ?, abbr = ?, color = ? WHERE id = ?",
                     (name, abbr_for(name, request.form.get("abbr")),
                      valid_color(request.form.get("color")), store_id))
        db().commit()
    except sqlite3.IntegrityError:
        toast(f"There's already a store called {name}.")
    return redirect(url_for("pantry.stores_page"))


def move(table, row_id, direction):
    rows = [r["id"] for r in q(f"SELECT id FROM {table} ORDER BY position, name COLLATE NOCASE")]
    if row_id not in rows:
        abort(404)
    i = rows.index(row_id)
    j = i + (1 if direction == "down" else -1)
    if 0 <= j < len(rows):
        rows[i], rows[j] = rows[j], rows[i]
    for pos, rid in enumerate(rows):
        db().execute(f"UPDATE {table} SET position = ? WHERE id = ?", (pos, rid))
    db().commit()


@bp.route("/stores/<int:store_id>/move", methods=["POST"])
def store_move(store_id):
    move("stores", store_id, request.form.get("dir"))
    return redirect(url_for("pantry.stores_page"))


@bp.route("/stores/<int:store_id>/delete", methods=["POST"])
def store_delete(store_id):
    s = get_or_404("stores", store_id)
    d = db()
    d.execute("DELETE FROM stores WHERE id = ?", (store_id,))
    # Items that used it as their usual store fall back to another of their stores.
    d.execute("""UPDATE items SET pref_store_id = (
                     SELECT s.id FROM item_stores x JOIN stores s ON s.id = x.store_id
                     WHERE x.item_id = items.id ORDER BY s.position LIMIT 1)
                 WHERE pref_store_id IS NULL""")
    d.commit()
    toast(f"Removed {s['name']}")
    return redirect(url_for("pantry.stores_page"))


@bp.route("/settings/store-display", methods=["POST"])
def store_display():
    if request.form.get("value") in ("icons", "names"):
        set_setting("store_display", request.form["value"])
        db().commit()
    return back(url_for("pantry.stores_page"))


@bp.route("/types/add", methods=["POST"])
def type_add():
    name = clean(request.form.get("name"), 40)
    if name:
        db().execute("INSERT OR IGNORE INTO item_types(name, position) VALUES (?, ?)",
                     (name, next_position("item_types")))
        db().commit()
    return redirect(url_for("pantry.stores_page") + "#types")


@bp.route("/types/<int:type_id>", methods=["POST"])
def type_rename(type_id):
    get_or_404("item_types", type_id)
    name = clean(request.form.get("name"), 40)
    if name:
        try:
            db().execute("UPDATE item_types SET name = ? WHERE id = ?", (name, type_id))
            db().commit()
        except sqlite3.IntegrityError:
            toast(f"There's already a type called {name}.")
    return redirect(url_for("pantry.stores_page") + "#types")


@bp.route("/types/<int:type_id>/move", methods=["POST"])
def type_move(type_id):
    move("item_types", type_id, request.form.get("dir"))
    return redirect(url_for("pantry.stores_page") + "#types")


@bp.route("/types/<int:type_id>/delete", methods=["POST"])
def type_delete(type_id):
    t = get_or_404("item_types", type_id)
    db().execute("DELETE FROM item_types WHERE id = ?", (type_id,))
    db().commit()
    toast(f"Removed {t['name']}. Its items now show under Other.")
    return redirect(url_for("pantry.stores_page") + "#types")
