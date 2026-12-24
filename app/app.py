"""Recipe Box: a small self-hosted family recipe app."""
import json
import os
import re
import sqlite3
import uuid
from pathlib import Path

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template, request,
                   send_from_directory, url_for)

import shopping

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
PHOTO_DIR = DATA_DIR / "photos"
DB_PATH = DATA_DIR / "recipes.db"
ALLOWED_PHOTO_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic"}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
app.secret_key = os.environ.get("SECRET_KEY") or "recipe-box-local"
app.config["DB_PATH"] = DB_PATH
APP_TITLE = os.environ.get("APP_TITLE", "Recipe Box")

SCHEMA = """
CREATE TABLE IF NOT EXISTS recipes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    ingredients TEXT NOT NULL DEFAULT '',
    directions  TEXT NOT NULL DEFAULT '',
    difficulty  INTEGER NOT NULL DEFAULT 0,
    serves      TEXT NOT NULL DEFAULT '',
    prep_time   TEXT NOT NULL DEFAULT '',
    rise_time   TEXT NOT NULL DEFAULT '',
    cook_time   TEXT NOT NULL DEFAULT '',
    cook_temp   TEXT NOT NULL DEFAULT '',
    source      TEXT NOT NULL DEFAULT '',
    notes       TEXT NOT NULL DEFAULT '',
    photo       TEXT,
    favorite    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS categories (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE
);
CREATE TABLE IF NOT EXISTS drafts (
    key        TEXT PRIMARY KEY,
    recipe_id  INTEGER REFERENCES recipes(id) ON DELETE CASCADE,
    data       TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS recipe_categories (
    recipe_id   INTEGER NOT NULL REFERENCES recipes(id) ON DELETE CASCADE,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    PRIMARY KEY (recipe_id, category_id)
);
"""

DEFAULT_CATEGORIES = [
    "Breakfast", "Lunch", "Dinner", "Bread", "Soups", "Sides",
    "Desserts", "Snacks", "Drinks",
]

SEED_RECIPES = [
    {
        "name": "Bread Bowls",
        "categories": ["Bread", "Soups"],
        "ingredients": "1 Tbsp + 1 tsp yeast\nPinch of sugar\n3 cups warm water\n"
                       "7-9 cups bread flour, divided\n1 Tbsp salt\n4 tsp melted butter\nEgg wash",
        "directions": "1 Tbsp + 1 tsp yeast, pinch of sugar, 3 cups warm water\n"
                      "Let sit 5 minutes til frothy\n"
                      "In mixing bowl: 7-9 cups bread flour (divided), 1 Tbsp salt, 4 tsp melted butter\n"
                      "Mix with paddle to just combined, then switch to hook\n"
                      "Knead 5-6 minutes\n"
                      "Rest in oiled bowl until doubled (about 1 hr)\n"
                      "Cut into 6 even pieces\n"
                      "Roll into bowl shape, score the tops\n"
                      "Rest 30 minutes\n"
                      "Egg wash\n"
                      "Bake 400° for 30-35 minutes",
        "difficulty": 2, "serves": "6 bowls", "prep_time": "", "rise_time": "1 hr + 30 min",
        "cook_time": "30-35 min", "cook_temp": "400°F", "source": "Family notebook",
        "notes": "Bread flour",
    },
    {
        "name": "Cinnamon Roll Insides",
        "categories": ["Bread", "Desserts", "Breakfast"],
        "ingredients": "Dough:\n1/2 cup warm water\n1 tsp yeast\n1 Tbsp + 1 tsp sugar\n"
                       "1 1/2 cup bread flour\n1/2 tsp salt\n2 Tbsp butter, melted and cooled\n"
                       "Topping:\n1 Tbsp cinnamon\n1/2 cup white sugar\n1/4 cup brown sugar\n"
                       "6 Tbsp butter, melted\n2 Tbsp corn syrup\n"
                       "Icing:\n1 1/4 powdered sugar\nPinch of salt\n2 Tbsp butter\n3-5 Tbsp milk",
        "directions": "Mix 1/2 cup warm water, 1 tsp yeast, 1 Tbsp + 1 tsp sugar\n"
                      "*Bloom 5 minutes*\n"
                      "Mix 1 1/2 cup bread flour, 1/2 tsp salt, 2 Tbsp melted and cooled butter\n"
                      "Add wet to dry\n"
                      "Knead 8 minutes once combined\n"
                      "Oil bowl and let rise 90 minutes\n"
                      "Punch down dough, roll into 7 inch log. Allow to rise 30 more minutes\n"
                      "Topping: 1 Tbsp cinnamon, 1/2 cup white sugar, 1/4 cup brown sugar (mixed together); "
                      "6 Tbsp butter melted, 2 Tbsp corn syrup\n"
                      "Mix butter and corn syrup in dish\n"
                      "Score dough 4-6 times\n"
                      "Dip in butter/corn syrup mixture\n"
                      "*Preheat 350 oven*\n"
                      "Coat in sugar mixture\n"
                      "Dump leftover butter mixture on top\n"
                      "Bake 25-30 minutes\n"
                      "*Icing:* 1 1/4 powdered sugar, pinch of salt, 2 Tbsp butter, 3-5 Tbsp milk. "
                      "Heat until combined",
        "difficulty": 3, "serves": "", "prep_time": "", "rise_time": "90 min + 30 min",
        "cook_time": "25-30 min", "cook_temp": "350°F", "source": "Family notebook",
        "notes": "Bread flour",
    },
    {
        "name": "3 Loaf Sandwich Bread",
        "categories": ["Bread"],
        "ingredients": "3 1/3 cups warm milk\n3.5 tsp yeast\nPinch of sugar\n4.5 cups AP flour",
        "directions": "Allow 3 1/3 cups warm milk, 3.5 tsp yeast and pinch sugar to bloom 5-10 minutes\n"
                      "Mixing bowl - 4.5 cups AP flour",
        "difficulty": 0, "serves": "3 loaves", "prep_time": "", "rise_time": "", "cook_time": "",
        "cook_temp": "", "source": "", "notes": "Still being written down. Finish me!",
    },
]

# Directions from the first version of the examples. If a database still has these
# untouched, the migration swaps in the as-written versions above.
OLD_SEED_DIRECTIONS_PREFIX = {
    "Bread Bowls": "Mix yeast, sugar and warm water. Let sit 5 minutes until frothy.",
    "Cinnamon Roll Insides": "Mix warm water, yeast and sugar. Bloom 5 minutes.",
    "3 Loaf Sandwich Bread": "Allow warm milk, yeast and a pinch of sugar to bloom 5-10 minutes.",
}

SCHEMA_VERSION = 2


# ---------------------------------------------------------------- database

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.execute("PRAGMA journal_mode = WAL")
    db.executescript(SCHEMA)
    shopping.init_schema(db)
    migrate(db)
    first_run = db.execute("SELECT COUNT(*) FROM categories").fetchone()[0] == 0 and \
        db.execute("SELECT COUNT(*) FROM recipes").fetchone()[0] == 0
    if first_run:
        for c in DEFAULT_CATEGORIES:
            db.execute("INSERT OR IGNORE INTO categories(name) VALUES (?)", (c,))
        if os.environ.get("SEED_EXAMPLES", "true").lower() in ("1", "true", "yes"):
            for r in SEED_RECIPES:
                save_recipe(db, None, r, r["categories"])
    db.commit()
    db.close()


def migrate(db):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version < 1:
        cols = {row[1] for row in db.execute("PRAGMA table_info(recipes)")}
        if "rise_time" not in cols:
            db.execute("ALTER TABLE recipes ADD COLUMN rise_time TEXT NOT NULL DEFAULT ''")
        for r in SEED_RECIPES:
            db.execute(
                "UPDATE recipes SET directions = ?, ingredients = ?, prep_time = ?, rise_time = ?, "
                "notes = ? WHERE name = ? AND directions LIKE ? || '%'",
                (r["directions"], r["ingredients"], r["prep_time"], r["rise_time"], r["notes"],
                 r["name"], OLD_SEED_DIRECTIONS_PREFIX[r["name"]]))
    if version < 2:
        shopping.seed(db)   # meals, stock and shopping lists
    db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def save_recipe(db, recipe_id, data, categories):
    fields = ["name", "ingredients", "directions", "difficulty", "serves", "prep_time",
              "rise_time", "cook_time", "cook_temp", "source", "notes"]
    values = [data.get(f, "") for f in fields]
    if recipe_id is None:
        cur = db.execute(
            f"INSERT INTO recipes ({', '.join(fields)}) VALUES ({', '.join('?' * len(fields))})",
            values)
        recipe_id = cur.lastrowid
    else:
        db.execute(
            f"UPDATE recipes SET {', '.join(f + ' = ?' for f in fields)}, "
            "updated_at = CURRENT_TIMESTAMP WHERE id = ?", values + [recipe_id])
    db.execute("DELETE FROM recipe_categories WHERE recipe_id = ?", (recipe_id,))
    for name in categories:
        name = name.strip()
        if not name:
            continue
        db.execute("INSERT OR IGNORE INTO categories(name) VALUES (?)", (name,))
        cat_id = db.execute("SELECT id FROM categories WHERE name = ?", (name,)).fetchone()[0]
        db.execute("INSERT OR IGNORE INTO recipe_categories VALUES (?, ?)", (recipe_id, cat_id))
    return recipe_id


def all_categories():
    return get_db().execute("""
        SELECT c.id, c.name, COUNT(rc.recipe_id) AS n
        FROM categories c LEFT JOIN recipe_categories rc ON rc.category_id = c.id
        GROUP BY c.id ORDER BY c.name COLLATE NOCASE""").fetchall()


def recipe_categories(recipe_id):
    return [r["name"] for r in get_db().execute("""
        SELECT c.name FROM categories c JOIN recipe_categories rc ON rc.category_id = c.id
        WHERE rc.recipe_id = ? ORDER BY c.name COLLATE NOCASE""", (recipe_id,))]


DRAFT_KEY_RE = re.compile(r"^(new-[0-9a-f]{8,32}|recipe-\d+)$")


def check_draft_key(key):
    if not key or not DRAFT_KEY_RE.match(key):
        abort(400)
    return key


def get_draft(key):
    row = get_db().execute("SELECT data FROM drafts WHERE key = ?", (key,)).fetchone()
    return json.loads(row["data"]) if row else None


def delete_draft(db, key):
    if key:
        db.execute("DELETE FROM drafts WHERE key = ?", (key,))


def unfinished_drafts():
    """Autosaved drafts, newest first, for the 'pick up where you left off' list."""
    out = []
    for row in get_db().execute("""
            SELECT d.key, d.recipe_id, d.data, d.updated_at, r.name AS recipe_name
            FROM drafts d LEFT JOIN recipes r ON r.id = d.recipe_id
            ORDER BY d.updated_at DESC"""):
        fields = json.loads(row["data"]).get("fields", {})
        name = (fields.get("name") or "").strip() or row["recipe_name"] or "Untitled recipe"
        if row["recipe_id"]:
            link = url_for("edit_recipe", recipe_id=row["recipe_id"], resume=1)
        else:
            link = url_for("new_recipe", draft=row["key"])
        out.append({"key": row["key"], "name": name, "is_new": not row["recipe_id"],
                    "updated_at": row["updated_at"], "link": link})
    return out


def get_recipe(recipe_id):
    row = get_db().execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    if row is None:
        abort(404)
    return row


@app.context_processor
def inject_globals():
    return {"app_title": APP_TITLE, "nav_categories": all_categories()}


@app.template_filter("lines")
def lines_filter(text):
    return [line.strip() for line in (text or "").splitlines() if line.strip()]


def is_heading(line):
    """Treat lines like 'Topping:' as sub-headings inside ingredient lists."""
    return line.endswith(":") and len(line) < 40


def starred(line):
    """Lines she marks with stars in the notebook (like *Bloom 5 minutes*) get highlighted."""
    return line.startswith("*") and len(line) > 1


def unstar(line):
    return re.sub(r"^\*\s*|\s*\*$", "", line).replace("*", "")


app.jinja_env.globals.update(is_heading=is_heading, starred=starred, unstar=unstar)


# ---------------------------------------------------------------- routes

@app.route("/")
def index():
    db = get_db()
    q = request.args.get("q", "").strip()
    scope = request.args.get("in", "all")
    category = request.args.get("category", "").strip()
    favorites = request.args.get("favorites") == "1"

    sql = "SELECT r.* FROM recipes r"
    where, params = [], []
    if category:
        sql += (" JOIN recipe_categories rc ON rc.recipe_id = r.id"
                " JOIN categories c ON c.id = rc.category_id")
        where.append("c.name = ?")
        params.append(category)
    if q:
        for term in re.split(r"[,\s]+", q):
            if not term:
                continue
            like = f"%{term}%"
            if scope == "name":
                where.append("r.name LIKE ?")
                params.append(like)
            elif scope == "ingredients":
                where.append("r.ingredients LIKE ?")
                params.append(like)
            else:
                where.append("(r.name LIKE ? OR r.ingredients LIKE ? OR r.notes LIKE ?)")
                params += [like, like, like]
    if favorites:
        where.append("r.favorite = 1")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY r.name COLLATE NOCASE"
    recipes = db.execute(sql, params).fetchall()
    cats = {r["id"]: recipe_categories(r["id"]) for r in recipes}
    drafts = [] if (q or category or favorites) else unfinished_drafts()
    return render_template("index.html", recipes=recipes, cats=cats, q=q, scope=scope,
                           category=category, favorites=favorites, drafts=drafts)


@app.route("/recipe/<int:recipe_id>")
def view_recipe(recipe_id):
    recipe = get_recipe(recipe_id)
    return render_template("recipe.html", r=recipe, categories=recipe_categories(recipe_id),
                           has_draft=get_draft(f"recipe-{recipe_id}") is not None,
                           back_meal=shopping.meal_by_id(request.args.get("meal", type=int)),
                           used_in=shopping.recipe_meals(recipe_id))


def form_to_data(form):
    try:
        difficulty = max(0, min(5, int(form.get("difficulty", 0) or 0)))
    except ValueError:
        difficulty = 0
    data = {k: form.get(k, "").strip() for k in
            ("name", "ingredients", "directions", "serves", "prep_time", "rise_time", "cook_time",
             "cook_temp", "source", "notes")}
    data["difficulty"] = difficulty
    cats = form.getlist("categories")
    cats += [c for c in form.get("new_categories", "").split(",") if c.strip()]
    return data, sorted({c.strip() for c in cats if c.strip()}, key=str.lower)


def handle_photo(db, recipe_id):
    if request.form.get("remove_photo"):
        remove_photo(db, recipe_id)
    f = request.files.get("photo")
    if not f or not f.filename:
        return
    ext = Path(f.filename).suffix.lower()
    if ext not in ALLOWED_PHOTO_EXT:
        flash("That photo type isn't supported. Use JPG, PNG, WEBP or GIF.")
        return
    remove_photo(db, recipe_id)
    name = f"{uuid.uuid4().hex}{ext}"
    f.save(PHOTO_DIR / name)
    db.execute("UPDATE recipes SET photo = ? WHERE id = ?", (name, recipe_id))


def remove_photo(db, recipe_id):
    row = db.execute("SELECT photo FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    if row and row["photo"]:
        (PHOTO_DIR / row["photo"]).unlink(missing_ok=True)
        db.execute("UPDATE recipes SET photo = NULL WHERE id = ?", (recipe_id,))


def render_edit(r, categories, is_new, draft_key, resume=False):
    return render_template("edit.html", r=r, categories=categories, is_new=is_new,
                           draft_key=draft_key, draft=get_draft(draft_key), resume=resume)


@app.route("/new", methods=["GET", "POST"])
def new_recipe():
    if request.method == "POST":
        data, cats = form_to_data(request.form)
        draft_key = request.form.get("draft_key", "")
        if draft_key and not DRAFT_KEY_RE.match(draft_key):
            draft_key = ""
        if not data["name"]:
            flash("Please give the recipe a name.")
            return render_edit(data, cats, True, draft_key or f"new-{uuid.uuid4().hex}")
        db = get_db()
        recipe_id = save_recipe(db, None, data, cats)
        handle_photo(db, recipe_id)
        delete_draft(db, draft_key)
        db.commit()
        return redirect(url_for("view_recipe", recipe_id=recipe_id))
    draft_key = request.args.get("draft", "")
    resume = bool(draft_key and DRAFT_KEY_RE.match(draft_key) and draft_key.startswith("new-"))
    if not resume:
        draft_key = f"new-{uuid.uuid4().hex}"
    preset = request.args.get("category")
    return render_edit({"difficulty": 0}, [preset] if preset else [], True, draft_key, resume)


@app.route("/recipe/<int:recipe_id>/edit", methods=["GET", "POST"])
def edit_recipe(recipe_id):
    recipe = get_recipe(recipe_id)
    if request.method == "POST":
        data, cats = form_to_data(request.form)
        if not data["name"]:
            flash("Please give the recipe a name.")
            return render_edit({**data, "id": recipe_id, "photo": recipe["photo"]}, cats, False,
                               f"recipe-{recipe_id}")
        db = get_db()
        save_recipe(db, recipe_id, data, cats)
        handle_photo(db, recipe_id)
        delete_draft(db, f"recipe-{recipe_id}")
        db.commit()
        return redirect(url_for("view_recipe", recipe_id=recipe_id))
    return render_edit(recipe, recipe_categories(recipe_id), False, f"recipe-{recipe_id}",
                       resume=request.args.get("resume") == "1")


@app.route("/drafts/<key>", methods=["POST"])
def save_draft(key):
    """Autosave from the edit form. Stored apart from the recipe until she presses Save."""
    check_draft_key(key)
    payload = request.get_json(force=True, silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("fields"), dict):
        abort(400)
    recipe_id = None
    if key.startswith("recipe-"):
        recipe_id = int(key.split("-", 1)[1])
        get_recipe(recipe_id)
    db = get_db()
    db.execute("""
        INSERT INTO drafts (key, recipe_id, data, updated_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(key) DO UPDATE SET data = excluded.data, updated_at = CURRENT_TIMESTAMP""",
               (key, recipe_id, json.dumps({"fields": payload["fields"],
                                            "savedAt": payload.get("savedAt")})))
    db.commit()
    return jsonify(ok=True)


@app.route("/drafts/<key>/discard", methods=["POST"])
def discard_draft(key):
    check_draft_key(key)
    db = get_db()
    delete_draft(db, key)
    db.commit()
    if request.is_json or request.headers.get("X-Requested-With"):
        return jsonify(ok=True)
    flash("Unfinished changes discarded.")
    return redirect(request.referrer or url_for("index"))


@app.route("/recipe/<int:recipe_id>/delete", methods=["POST"])
def delete_recipe(recipe_id):
    get_recipe(recipe_id)
    db = get_db()
    remove_photo(db, recipe_id)
    db.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,))
    db.commit()
    flash("Recipe deleted.")
    return redirect(url_for("index"))


@app.route("/recipe/<int:recipe_id>/favorite", methods=["POST"])
def toggle_favorite(recipe_id):
    get_recipe(recipe_id)
    db = get_db()
    db.execute("UPDATE recipes SET favorite = 1 - favorite WHERE id = ?", (recipe_id,))
    db.commit()
    return redirect(request.referrer or url_for("view_recipe", recipe_id=recipe_id))


@app.route("/categories", methods=["GET", "POST"])
def categories():
    db = get_db()
    if request.method == "POST":
        action = request.form.get("action")
        if action == "add":
            name = request.form.get("name", "").strip()
            if name:
                db.execute("INSERT OR IGNORE INTO categories(name) VALUES (?)", (name,))
        elif action == "rename":
            cat_id = request.form.get("id")
            name = request.form.get("name", "").strip()
            if name:
                try:
                    db.execute("UPDATE categories SET name = ? WHERE id = ?", (name, cat_id))
                except sqlite3.IntegrityError:
                    flash(f"There is already a category called {name}.")
        elif action == "delete":
            db.execute("DELETE FROM categories WHERE id = ?", (request.form.get("id"),))
        db.commit()
        return redirect(url_for("categories"))
    return render_template("categories.html")


@app.route("/photos/<path:name>")
def photo(name):
    return send_from_directory(PHOTO_DIR, name, max_age=86400)


@app.route("/healthz")
def healthz():
    return "ok"


@app.errorhandler(404)
def not_found(_e):
    return render_template("404.html"), 404


app.register_blueprint(shopping.bp)
init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)), debug=True)
